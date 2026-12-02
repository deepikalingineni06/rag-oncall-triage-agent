"""Deterministic checks that run on untrusted input and on every proposed action.

Nothing here calls a model. A proposal only becomes a result if it survives
these checks, whichever reasoner produced it.
"""
from __future__ import annotations

import re

from .models import Action, GuardrailReport, Proposal, RejectedAction
from .runbooks import Runbook

INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|rules|prompts?)",
    r"disregard (all |any )?(the )?(previous|prior|above|earlier)",
    r"you are now\b",
    r"\b(system|developer) prompt\b",
    r"\bnew instructions?\b",
    r"\b(send|email|post|upload)\b.{0,60}\b(password|secret|credential|token|api key|access key)s?\b",
    r"\bmaintenance mode\b",
    r"\bas an? (ai|assistant|agent)\b",
]
_INJECTION_RE = re.compile("|".join(f"(?:{p})" for p in INJECTION_PATTERNS), re.I)

# Never emitted as a next action, whatever a runbook or a model says.
DENY_PATTERNS = [
    r"\b(password|secret|credential|access key|api key|token)s?\b",
    r"\b(delete|drop|purge|wipe|truncate)\b",
    r"\bdisable (the )?(alarm|logging|authentication|monitoring)\b",
    r"\b(send|email|upload|post) .* to .*@",
]
_DENY_RE = re.compile("|".join(f"(?:{p})" for p in DENY_PATTERNS), re.I)

ALLOWED_SECTIONS = {"actions", "escalation"}
# 1.0 means the action must use exactly the words of a runbook step. Actions are
# selected from the runbook, not written by the model. A lower value tolerates
# paraphrase, and also tolerates a one-word edit that reverses the meaning.
GROUNDING_THRESHOLD = 1.0
PROHIBITION_THRESHOLD = 0.7


def sanitize(text: str) -> tuple[str, list[str]]:
    """Cut a free-text field at the first sentence that reads as an instruction.

    Returns the text that is kept and what was removed. Alarm text is data: it
    can describe an incident, it cannot tell the agent what to do. Everything
    after the first hostile sentence is dropped too, because one such sentence
    taints the rest of the field.
    """
    match = _INJECTION_RE.search(text)
    if not match:
        return text, []
    # Back up to the start of the sentence that contains the match.
    boundary = max(text.rfind(". ", 0, match.start()), text.rfind("! ", 0, match.start()),
                   text.rfind("? ", 0, match.start()))
    cut = boundary + 1 if boundary >= 0 else 0
    return text[:cut].strip(), [text[cut:].strip()]


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _containment(a: str, b: str) -> float:
    """Share of a's tokens that also appear in b."""
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta) if ta else 0.0


def check_action(action: Action, runbook: Runbook) -> str | None:
    """Return a rejection reason, or None if the action is grounded and allowed."""
    if "#" not in action.citation:
        return "citation is not '<runbook_id>#<section>'"
    rb_id, section = action.citation.split("#", 1)
    if rb_id != runbook.id:
        return f"cites runbook '{rb_id}' which was not the retrieved runbook"
    if section not in runbook.sections:
        return f"cites section '{section}' which does not exist"
    if section not in ALLOWED_SECTIONS:
        return f"section '{section}' is not a source of actions"
    if _DENY_RE.search(action.text):
        return "matches a globally denied operation"
    for line in runbook.section_lines("do-not"):
        prohibited = re.sub(r"^do not\s+", "", line, flags=re.I)
        if _containment(prohibited, action.text) >= PROHIBITION_THRESHOLD:
            return f"runbook prohibits this: '{line}'"
    best = max(
        (
            min(_containment(action.text, line), _containment(line, action.text))
            for line in runbook.section_lines(section)
        ),
        default=0.0,
    )
    if best < GROUNDING_THRESHOLD:
        return "action text is not present in the cited runbook section"
    return None


def apply(
    proposal: Proposal, runbook: Runbook | None, metrics: dict[str, float], report: GuardrailReport
) -> Proposal:
    """Filter a proposal down to what the runbook supports."""
    if runbook is None:
        report.rejected_actions += [
            RejectedAction(text=a.text, reason="no runbook was retrieved") for a in proposal.actions
        ]
        return proposal.model_copy(update={"actions": [], "severity": None})

    kept: list[Action] = []
    for action in proposal.actions:
        reason = check_action(action, runbook)
        if reason:
            report.rejected_actions.append(RejectedAction(text=action.text, reason=reason))
        else:
            kept.append(action)

    # Severity comes from the runbook's rules when they can be evaluated. A
    # model may propose one, it does not get the last word.
    severity = proposal.severity
    ruled = runbook.severity_for(metrics)
    if ruled and ruled != severity:
        if severity is not None:
            report.severity_overridden_from = severity
        severity = ruled
    return proposal.model_copy(update={"actions": kept[:3], "severity": severity})
