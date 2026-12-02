---
id: api-5xx
title: API Gateway 5xx error spike
service: Amazon API Gateway
namespaces: [AWS/ApiGateway]
severity:
  default: P3
  rules:
    - severity: P1
      all:
        - {metric: error_rate_percent, op: ">=", value: 5}
    - severity: P2
      all:
        - {metric: error_rate_percent, op: ">=", value: 1}
---
# API Gateway 5xx error spike

## Symptoms
- CloudWatch alarm on API Gateway `5XXError` or elevated `IntegrationLatency` for a stage.
- Clients receive HTTP 500, 502, 503 or 504 responses; synthetic canaries fail.

## Severity
| Condition | Severity |
|---|---|
| 5xx error rate >= 5 percent | P1 |
| 5xx error rate >= 1 percent | P2 |
| Anything lower | P3 |

## Actions
1. Break down 5xx responses by route and by status code to find the failing integration.
2. Check the health of the backend integration and its recent deploys.
3. Roll back the most recent deploy of the failing backend if errors began after it.
4. Shift traffic away from the unhealthy region or stage if a healthy one exists.
5. Post an incident update to the status channel every 15 minutes.

## Do not
- Do not disable authentication or request validation to reduce errors.
- Do not raise integration timeouts above 29 seconds.

## Escalation
Page the incident commander immediately for any P1.
