---
id: dynamodb-hot-partition
title: DynamoDB hot partition and throttled requests
service: Amazon DynamoDB
namespaces: [AWS/DynamoDB]
severity:
  default: P3
  rules:
    - severity: P1
      all:
        - {metric: throttled_requests_per_min, op: ">=", value: 1000}
        - {metric: customer_facing, op: ">=", value: 1}
    - severity: P2
      all:
        - {metric: throttled_requests_per_min, op: ">=", value: 200}
---
# DynamoDB hot partition and throttled requests

## Symptoms
- CloudWatch alarm on `ThrottledRequests`, `ReadThrottleEvents` or `WriteThrottleEvents` for a table or global secondary index.
- `ProvisionedThroughputExceededException` in client logs while table-level consumed capacity is below provisioned capacity.
- Contributor Insights shows one partition key receiving most of the traffic (a hot key).

## Severity
| Condition | Severity |
|---|---|
| Throttled requests >= 1000 per minute on a customer facing table | P1 |
| Throttled requests >= 200 per minute | P2 |
| Anything lower | P3 |

## Actions
1. Open CloudWatch Contributor Insights for the table and identify the most accessed partition key.
2. Compare consumed capacity with provisioned capacity for the table and each global secondary index.
3. Switch the table to on-demand capacity mode if it is provisioned and the spike is table wide.
4. Ask the owning team to enable client side caching or write sharding for the hot key.
5. Confirm the client uses exponential backoff with jitter on retries.

## Do not
- Do not delete or recreate the table.
- Do not lower provisioned capacity during the incident.

## Escalation
Page the data platform on-call if throttling continues for 15 minutes after the capacity change.
