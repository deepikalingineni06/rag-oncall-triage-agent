---
id: rds-connections
title: RDS database connection exhaustion
service: Amazon RDS
namespaces: [AWS/RDS]
severity:
  default: P3
  rules:
    - severity: P1
      all:
        - {metric: connections_percent_of_max, op: ">=", value: 98}
        - {metric: customer_facing, op: ">=", value: 1}
    - severity: P2
      all:
        - {metric: connections_percent_of_max, op: ">=", value: 85}
---
# RDS database connection exhaustion

## Symptoms
- CloudWatch alarm on RDS `DatabaseConnections` approaching the instance `max_connections` value.
- Application logs show `too many connections` or connection pool timeout errors.

## Severity
| Condition | Severity |
|---|---|
| Connections >= 98 percent of max on a customer facing database | P1 |
| Connections >= 85 percent of max | P2 |
| Anything lower | P3 |

## Actions
1. List connections by client host and user to find which service holds the most connections.
2. Check for a connection leak: idle in transaction sessions older than five minutes.
3. Restart the leaking application service to release its connections.
4. Route the service through RDS Proxy if it opens a connection per request.
5. Terminate idle in transaction sessions older than five minutes.

## Do not
- Do not reboot the database instance during business hours without incident commander approval.
- Do not raise max_connections above the instance class memory guidance.

## Escalation
Page the database on-call if connections stay above 95 percent for 10 minutes.
