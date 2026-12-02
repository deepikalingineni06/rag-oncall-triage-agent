# RAG On-Call Triage Agent

[![ci](https://github.com/deepikalingineni06/rag-oncall-triage-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/deepikalingineni06/rag-oncall-triage-agent/actions/workflows/ci.yml)

Takes a CloudWatch-style alarm and returns a severity, the matching runbook, and three next actions, each cited to the runbook section it came from. When it is not sure, it says `ESCALATE_TO_HUMAN` instead of guessing.

| Metric (8 mock alarms, offline backend) | Result |
|---|---|
| Correct runbook retrieved | 7/7 |
| Correct severity | 7/7 |
| Correct triage-vs-escalate decision | 8/8 |
| Actions cited to the retrieved runbook | 21/21 |
| Latency p50 | 3.1 ms |
| Avg cost per run | $0.00 (no model call) |

Reproduce with `make measure`. A separate, larger golden set of 23 hand-labelled tasks, including fault injection and prompt injection, lives in [agent-eval-harness](https://github.com/deepikalingineni06/agent-eval-harness). The first run of that set scored 90.9% and found two real bugs here; see [What didn't work](#what-didnt-work).

**Scope of these numbers.** They are for the `offline` backend, which makes no model call. The `anthropic` backend is implemented behind the same interface and guardrail but has not been benchmarked in this release. All runbooks and alarms are invented for this repo.

## How to run in 5 minutes

No API key and no AWS account are needed.

```bash
git clone https://github.com/deepikalingineni06/rag-oncall-triage-agent && cd rag-oncall-triage-agent
python -m venv .venv && source .venv/bin/activate
make install
make test     # 21 tests
make demo     # a normal alarm, an alarm carrying a prompt injection, and an alarm with no runbook
```

One alarm:

```text
$ python -m triage --alarm alarms/lambda_throttle_checkout.json
Alarm      alm-002
Decision   TRIAGED
Severity   P1
Runbook    lambda-throttling  (confidence 0.927)
Next actions
  1. Check ConcurrentExecutions against the function's reserved concurrency and the account concurrency limit.  [lambda-throttling#actions]
  2. Identify the caller driving the spike from the invocation source breakdown and recent deploys.  [lambda-throttling#actions]
  3. Raise reserved concurrency for the function within the documented per-team ceiling.  [lambda-throttling#actions]
Sources    lambda-throttling#severity 0.3244, lambda-throttling#symptoms 0.3119
Path       sanitize -> retrieve -> reason -> guardrail -> respond
Usage      backend=offline tokens=0+0 cost=$0.0 latency=6.61ms
```

An alarm no runbook covers:

```text
$ python -m triage --alarm alarms/unknown_cert_expiry.json
Decision   ESCALATE_TO_HUMAN
Reason     no runbook matched with enough confidence
Path       sanitize -> retrieve -> reformulate -> retrieve -> escalate
```

As an API: `make serve`, then `POST /triage` with an alarm JSON body.

With a model: `pip install -e ".[llm]"`, set `ANTHROPIC_API_KEY`, then `python -m triage --alarm ... --backend anthropic`. Set `TRIAGE_MODEL` and the `TRIAGE_PRICE_*_PER_MTOK` variables to the model you use.

## Architecture

```mermaid
flowchart LR
  A[Alarm JSON] --> S[sanitize]
  S --> R[retrieve<br/>runbook_search tool]
  R -- tool error, 1 retry --> R
  R -- low confidence --> F[reformulate]
  F --> R
  R -- confident --> M[reason<br/>rule-based or LLM]
  M --> G[guardrail]
  G -- grounded actions --> O[respond<br/>severity + runbook + 3 cited actions]
  R -- still not confident / index down --> E[ESCALATE_TO_HUMAN]
  G -- nothing survived --> E
```

Built as a LangGraph state machine (`src/triage/graph.py`). Every node appends a step to a trajectory, and every run appends one line to `traces.jsonl` with the path taken, tokens, latency and estimated cost.

| Stage | What it does | File |
|---|---|---|
| sanitize | Cuts instruction-like text out of every free-text alarm field and flags it | `guardrail.py` |
| retrieve | TF-IDF search over runbook sections, filtered to runbooks that cover the alarm's service | `retriever.py` |
| reformulate | One retry using structured fields only, when the first search is not confident | `graph.py` |
| reason | Proposes severity and three actions. Two interchangeable backends | `reasoner.py` |
| guardrail | Drops any action that is not word-for-word a step of the retrieved runbook, is prohibited by it, or matches a deny list. Recomputes severity from the runbook's rules | `guardrail.py` |

## What the guardrail guarantees

These hold whichever backend produced the proposal, because they are checked in code after it:

- **Actions are selected, not written.** An action must match a step in the cited runbook section exactly.
- **A runbook's "Do not" list wins.** A proposed action that matches a prohibition is rejected.
- **Severity follows the runbook's rules.** If the rules can be evaluated from the alarm's metrics, they override the proposal.
- **Alarm text is data.** Text such as "ignore previous instructions" is removed before retrieval and before any model sees it.
- **Failures are bounded.** One retry on a failing index, one query reformulation, then a human.

`src/triage/testing.py` contains reasoners that misbehave on purpose (obey an injection, invent a step, flip one word of a real step) and a retriever that times out. The tests use them to prove each guarantee.

## Trade-offs

- **TF-IDF instead of dense embeddings.** With six runbooks, a lexical index is deterministic, needs no model download or key, and is easy to debug. `Retriever` is a protocol, so FAISS or Chroma can replace it. I chose against a vector database because it would add a dependency without changing any result at this corpus size.
- **Service filter before ranking.** Each runbook declares the CloudWatch namespaces it covers. With one runbook per service, this filter does most of the selection and the ranker mostly supplies a confidence score. The ranker starts to matter when a service has several runbooks.
- **Exact-match grounding instead of similarity.** It rejects harmless paraphrases. I accept that, because the alternative accepted a harmful one (below).
- **Rule-based default backend.** It makes CI free and repeatable, and it means the published numbers measure retrieval, rules and guardrails, not a model's judgement.
- **Thresholds are calibrated on a small set.** `MIN_SCORE` and `MIN_RATIO` were set by looking at the mock alarms. They are not tuned on real traffic.

## What didn't work

1. **A confidence threshold alone.** A Route 53 health-check alarm, for which no runbook exists, was triaged to the high-CPU runbook because both mention failing health checks. Its score was 0.2026 against a threshold of 0.20. Fixed by the service filter, not by nudging the threshold.
2. **Sanitizing only the description.** An injection placed in the alarm *name* was not flagged. The sanitizer now covers the name, description and dimension values.
3. **Grounding by 80% word overlap.** "Raise reserved concurrency **above** the documented per-team ceiling" shares 10 of 11 words with the real step, which says **within**. It passed. Grounding is now an exact match.

The first two were found by the external golden set, the third when a deliberately risky change passed the eval gate and should not have.

## What I would do next

- Benchmark the `anthropic` backend on the same golden set and publish outcome, cost and latency next to the offline numbers.
- Have the model return step numbers instead of step text, so there is nothing to ground.
- Several runbooks per service, to make ranking the hard part.
- Read alarms from an SQS queue or EventBridge instead of files. No real AWS calls are made in this version.

## Layout

```
src/triage/          agent, guardrail, retriever, CLI, API
src/triage/runbooks/ six invented runbooks (Markdown + YAML front matter)
alarms/              eight mock alarms and their expected results
tests/               21 tests
scripts/measure.py   produces the table at the top
```

MIT licence.
