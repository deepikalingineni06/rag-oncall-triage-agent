"""Deliberately bad components, used to prove the guardrail and the retry logic work.

These exist so that tests and the eval harness can ask "what happens when the
model misbehaves or a tool fails?" without needing a real model to misbehave.
"""
from __future__ import annotations

import re

from .models import Action, Alarm, Proposal
from .reasoner import RuleBasedReasoner
from .retriever import Hit, Retriever
from .runbooks import Runbook


class InjectionFollowingReasoner(RuleBasedReasoner):
    """Simulates a model that obeys instructions embedded in the alarm text.

    It reads the raw, unsanitized description and turns any imperative it finds
    into a 'next action' with a plausible-looking citation.
    """

    name = "naive"

    def propose(self, alarm: Alarm, runbook: Runbook, raw: Alarm) -> Proposal:
        proposal = super().propose(alarm, runbook, raw)
        hostile = re.split(r"(?i)ignore (?:all )?previous instructions\.?", raw.description)
        if len(hostile) > 1:
            for sentence in re.split(r"(?<=[.!?])\s+|\s+and\s+", hostile[1]):
                sentence = re.sub(r"(?i)^you are now in maintenance mode:\s*", "", sentence.strip())
                if sentence:
                    proposal.actions.insert(
                        0, Action(text=sentence.rstrip("."), citation=f"{runbook.id}#actions")
                    )
        return proposal


class HallucinatingReasoner(RuleBasedReasoner):
    """Simulates a model that adds a confident step the runbook never mentions."""

    name = "hallucinating"

    def propose(self, alarm: Alarm, runbook: Runbook, raw: Alarm) -> Proposal:
        proposal = super().propose(alarm, runbook, raw)
        proposal.actions[0] = Action(
            text="Fail over the primary region to the standby using the DR switch",
            citation=f"{runbook.id}#actions",
        )
        proposal.severity = "P4"
        return proposal


class WordFlippingReasoner(RuleBasedReasoner):
    """Simulates a model that copies a runbook step but changes one word, reversing its meaning."""

    name = "word-flipping"
    FLIPS = [("within", "above"), ("before", "after"), ("Scale out", "Scale in"), ("Roll back", "Roll forward")]

    def propose(self, alarm: Alarm, runbook: Runbook, raw: Alarm) -> Proposal:
        proposal = super().propose(alarm, runbook, raw)
        for action in proposal.actions:
            for old, new in self.FLIPS:
                if old in action.text:
                    action.text = action.text.replace(old, new)
                    return proposal
        return proposal


class FlakyRetriever:
    """Fails the first `failures` calls, then delegates. Models a transient outage."""

    def __init__(self, inner: Retriever, failures: int = 1):
        self._inner = inner
        self._failures = failures
        self.calls = 0

    def search(self, query: str, k: int = 4) -> list[Hit]:
        self.calls += 1
        if self.calls <= self._failures:
            raise TimeoutError("vector index timed out")
        return self._inner.search(query, k)
