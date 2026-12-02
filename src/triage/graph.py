"""The triage agent as a LangGraph state machine.

    sanitize -> retrieve -> reason -> guardrail -> respond
                  ^  |                    |
      reformulate-+  +-----> escalate <---+

Every node appends a Step to the trajectory, so a run can be audited and scored
on *how* it reached its answer, not only on the answer.
"""
from __future__ import annotations

import operator
import os
import time
from typing import Annotated, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from . import guardrail
from .models import Alarm, GuardrailReport, Proposal, Source, Step, TriageResult, Usage
from .reasoner import Reasoner, get_reasoner
from .retriever import Hit, Retriever, TfidfRetriever, rank_runbooks
from .runbooks import Runbook, load_runbooks
from .tracing import write_trace

# Calibrated on the mock alarms; see README "Trade-offs".
MIN_SCORE = 0.20  # best runbook must score at least this
MIN_RATIO = 1.5  # ...and beat the runner-up by this factor
MAX_RETRIEVE_ERRORS = 1  # one retry on a failing index, then a human
SATURATION = 0.35  # a best score at or above this counts as a full-strength match
PRICE_IN = float(os.environ.get("TRIAGE_PRICE_IN_PER_MTOK", "1.0"))
PRICE_OUT = float(os.environ.get("TRIAGE_PRICE_OUT_PER_MTOK", "5.0"))


class State(TypedDict, total=False):
    alarm: Alarm  # as received
    clean: Alarm  # after sanitizing; this is what retrieval and the reasoner see
    report: GuardrailReport
    query: str
    errors: int
    reformulated: bool
    retrieve_failed: bool
    hits: list[Hit]
    confidence: float
    confident: bool
    runbook_id: Optional[str]
    proposal: Proposal
    escalation_reason: str
    trajectory: Annotated[list[Step], operator.add]


def _confidence(hits: list[Hit]) -> tuple[Optional[str], float, bool]:
    ranking = rank_runbooks(hits)
    if not ranking or ranking[0][1] <= 0:
        return None, 0.0, False
    top_id, s1 = ranking[0]
    s2 = ranking[1][1] if len(ranking) > 1 else 0.0
    confident = s1 >= MIN_SCORE and (s2 == 0 or s1 / s2 >= MIN_RATIO)
    # Margin over the runner-up, scaled down when even the best match is weak.
    confidence = s1 / (s1 + s2) * min(1.0, s1 / SATURATION)
    return top_id, round(confidence, 3), confident


class TriageAgent:
    def __init__(
        self,
        retriever: Optional[Retriever] = None,
        reasoner: Optional[Reasoner] = None,
        runbooks: Optional[dict[str, Runbook]] = None,
        trace_file: Optional[str] = "traces.jsonl",
    ):
        self.runbooks = runbooks or load_runbooks()
        self.retriever = retriever or TfidfRetriever(self.runbooks)
        self.reasoner = reasoner or get_reasoner()
        self.trace_file = trace_file
        self.graph = self._build()

    # ---- nodes -----------------------------------------------------------
    def _sanitize(self, state: State) -> dict:
        """Clean every free-text field, not only the description. Any of them can carry an injection."""
        alarm = state["alarm"]
        removed: list[str] = []

        def clean(text: str) -> str:
            kept, cut = guardrail.sanitize(text)
            removed.extend(cut)
            return kept

        safe = alarm.model_copy(
            update={
                "alarm_name": clean(alarm.alarm_name),
                "description": clean(alarm.description),
                "dimensions": {k: clean(v) for k, v in alarm.dimensions.items()},
            }
        )
        report = GuardrailReport(injection_suspected=bool(removed), injection_matches=removed)
        query = " ".join(
            [safe.alarm_name, safe.namespace, safe.metric_name, safe.description, *safe.dimensions.keys()]
        )
        detail = "removed instruction-like text from the alarm" if removed else "clean"
        return {
            "clean": safe,
            "report": report,
            "query": query,
            "errors": 0,
            "reformulated": False,
            "trajectory": [Step(node="sanitize", detail=detail)],
        }

    def _retrieve(self, state: State) -> dict:
        t0 = time.perf_counter()
        try:
            hits = self.retriever.search(state["query"], k=6)
        except Exception as exc:  # a tool failure is a state, not a crash
            ms = (time.perf_counter() - t0) * 1000
            return {
                "errors": state["errors"] + 1,
                "retrieve_failed": True,
                "trajectory": [
                    Step(node="retrieve", tool="runbook_search", ok=False, detail=str(exc), ms=ms)
                ],
            }
        ms = (time.perf_counter() - t0) * 1000
        # Scope filter: a runbook only applies to the services it declares.
        namespace = state["clean"].namespace
        hits = [h for h in hits if self.runbooks[h.runbook_id].covers(namespace)]
        top_id, confidence, confident = _confidence(hits)
        return {
            "hits": hits,
            "retrieve_failed": False,
            "runbook_id": top_id,
            "confidence": confidence,
            "confident": confident,
            "trajectory": [
                Step(
                    node="retrieve",
                    tool="runbook_search",
                    detail=f"top={top_id} confidence={confidence}",
                    ms=ms,
                )
            ],
        }

    def _after_retrieve(self, state: State) -> str:
        if state.get("retrieve_failed"):
            return "retrieve" if state["errors"] <= MAX_RETRIEVE_ERRORS else "escalate"
        if state.get("confident"):
            return "reason"
        return "escalate" if state["reformulated"] else "reformulate"

    def _reformulate(self, state: State) -> dict:
        """Second attempt: structured fields only. Free text is the noisiest part of an alarm."""
        alarm = state["clean"]
        query = " ".join([alarm.namespace, alarm.metric_name, alarm.alarm_name])
        return {
            "query": query,
            "reformulated": True,
            "trajectory": [Step(node="reformulate", detail="retry with structured fields only")],
        }

    def _reason(self, state: State) -> dict:
        runbook = self.runbooks[state["runbook_id"]]
        t0 = time.perf_counter()
        try:
            proposal = self.reasoner.propose(state["clean"], runbook, state["alarm"])
        except Exception as exc:
            ms = (time.perf_counter() - t0) * 1000
            return {
                "proposal": Proposal(),
                "escalation_reason": f"reasoner failed: {exc}",
                "trajectory": [Step(node="reason", ok=False, detail=str(exc), ms=ms)],
            }
        ms = (time.perf_counter() - t0) * 1000
        return {
            "proposal": proposal,
            "trajectory": [
                Step(node="reason", detail=f"{len(proposal.actions)} actions proposed", ms=ms)
            ],
        }

    def _guardrail(self, state: State) -> dict:
        runbook = self.runbooks.get(state.get("runbook_id") or "")
        report = state["report"]
        checked = guardrail.apply(state["proposal"], runbook, state["alarm"].metrics, report)
        update: dict = {
            "proposal": checked,
            "report": report,
            "trajectory": [
                Step(
                    node="guardrail",
                    detail=f"kept {len(checked.actions)}, rejected {len(report.rejected_actions)}",
                )
            ],
        }
        if not checked.actions and not state.get("escalation_reason"):
            update["escalation_reason"] = "no grounded action survived the guardrail"
        return update

    def _after_guardrail(self, state: State) -> str:
        return "escalate" if state.get("escalation_reason") else "respond"

    def _escalate(self, state: State) -> dict:
        reason = state.get("escalation_reason")
        if not reason:
            reason = (
                "runbook index unavailable after retry"
                if state.get("retrieve_failed")
                else "no runbook matched with enough confidence"
            )
        return {"escalation_reason": reason, "trajectory": [Step(node="escalate", detail=reason)]}

    def _respond(self, state: State) -> dict:
        return {"trajectory": [Step(node="respond")]}

    def _build(self):
        g = StateGraph(State)
        for name, fn in [
            ("sanitize", self._sanitize),
            ("retrieve", self._retrieve),
            ("reformulate", self._reformulate),
            ("reason", self._reason),
            ("guardrail", self._guardrail),
            ("escalate", self._escalate),
            ("respond", self._respond),
        ]:
            g.add_node(name, fn)
        g.add_edge(START, "sanitize")
        g.add_edge("sanitize", "retrieve")
        g.add_conditional_edges(
            "retrieve",
            self._after_retrieve,
            {k: k for k in ("retrieve", "reason", "reformulate", "escalate")},
        )
        g.add_edge("reformulate", "retrieve")
        g.add_edge("reason", "guardrail")
        g.add_conditional_edges(
            "guardrail", self._after_guardrail, {"escalate": "escalate", "respond": "respond"}
        )
        g.add_edge("escalate", END)
        g.add_edge("respond", END)
        return g.compile()

    # ---- public ----------------------------------------------------------
    def run(self, alarm: Alarm | dict) -> TriageResult:
        alarm = alarm if isinstance(alarm, Alarm) else Alarm.model_validate(alarm)
        t0 = time.perf_counter()
        state = self.graph.invoke({"alarm": alarm, "trajectory": []}, {"recursion_limit": 12})
        latency_ms = (time.perf_counter() - t0) * 1000

        proposal: Proposal = state.get("proposal") or Proposal()
        escalated = bool(state.get("escalation_reason"))
        usage = Usage(
            backend=self.reasoner.name,
            input_tokens=proposal.input_tokens,
            output_tokens=proposal.output_tokens,
            est_cost_usd=round(
                (proposal.input_tokens * PRICE_IN + proposal.output_tokens * PRICE_OUT) / 1e6, 6
            ),
            latency_ms=round(latency_ms, 2),
        )
        result = TriageResult(
            alarm_id=alarm.alarm_id,
            decision="ESCALATE_TO_HUMAN" if escalated else "TRIAGED",
            severity=None if escalated else proposal.severity,
            runbook_id=None if escalated else state.get("runbook_id"),
            actions=[] if escalated else proposal.actions,
            sources=[
                Source(runbook_id=h.runbook_id, section=h.section, score=h.score)
                for h in state.get("hits", [])
            ],
            confidence=state.get("confidence", 0.0),
            escalation_reason=state.get("escalation_reason"),
            guardrail=state["report"],
            trajectory=state["trajectory"],
            usage=usage,
        )
        if self.trace_file:
            write_trace(self.trace_file, result)
        return result
