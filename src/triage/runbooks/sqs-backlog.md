---
id: sqs-backlog
title: SQS queue backlog and dead-letter queue growth
service: Amazon SQS
namespaces: [AWS/SQS]
severity:
  default: P3
  rules:
    - severity: P1
      all:
        - {metric: oldest_message_age_sec, op: ">=", value: 3600}
        - {metric: customer_facing, op: ">=", value: 1}
    - severity: P2
      all:
        - {metric: oldest_message_age_sec, op: ">=", value: 900}
    - severity: P2
      all:
        - {metric: dlq_messages, op: ">=", value: 100}
---
# SQS queue backlog and dead-letter queue growth

## Symptoms
- CloudWatch alarm on `ApproximateAgeOfOldestMessage` or `ApproximateNumberOfMessagesVisible` for a queue.
- Messages arriving in the dead-letter queue (DLQ); consumers falling behind producers.

## Severity
| Condition | Severity |
|---|---|
| Oldest message older than 3600 seconds on a customer facing queue | P1 |
| Oldest message older than 900 seconds, or 100 or more messages in the DLQ | P2 |
| Anything lower | P3 |

## Actions
1. Check consumer health: running task count, consumer error rate and last successful receive.
2. Inspect a sample of dead-letter queue messages to find the failure reason.
3. Scale out the consumer service within the autoscaling maximum.
4. Pause the upstream producer if the backlog is growing faster than consumers can drain it.
5. Redrive the dead-letter queue only after the consumer bug is fixed.

## Do not
- Do not purge the queue.
- Do not redrive the dead-letter queue while consumers are still failing.

## Escalation
Page the owning service team if the oldest message age is still rising after 20 minutes.
