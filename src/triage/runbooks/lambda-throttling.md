---
id: lambda-throttling
title: Lambda throttling
service: AWS Lambda
namespaces: [AWS/Lambda]
severity:
  default: P3
  rules:
    - severity: P1
      all:
        - {metric: customer_facing, op: ">=", value: 1}
        - {metric: throttles_per_min, op: ">=", value: 100}
    - severity: P2
      all:
        - {metric: throttles_per_min, op: ">=", value: 100}
---
# Lambda throttling

## Symptoms
- CloudWatch alarm on the Lambda `Throttles` metric, or `ConcurrentExecutions` flat at the account or reserved concurrency limit.
- Invocations rejected with `TooManyRequestsException` / `Rate Exceeded` (HTTP 429).
- Async event sources retry and event age grows; synchronous callers see 429 errors.

## Severity
| Condition | Severity |
|---|---|
| Function is customer facing and throttles >= 100 per minute | P1 |
| Throttles >= 100 per minute on an internal function | P2 |
| Anything lower | P3 |

## Actions
1. Check ConcurrentExecutions against the function's reserved concurrency and the account concurrency limit.
2. Identify the caller driving the spike from the invocation source breakdown and recent deploys.
3. Raise reserved concurrency for the function within the documented per-team ceiling.
4. Enable or lower the batch size on the event source mapping to smooth the burst.
5. Request an account concurrency limit increase if the account limit is the bottleneck.

## Do not
- Do not remove reserved concurrency from neighbouring functions to free capacity.
- Do not disable the alarm.

## Escalation
Page the owning service team if throttling persists for 15 minutes after raising concurrency.
