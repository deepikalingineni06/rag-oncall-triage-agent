---
id: high-cpu
title: High CPU on compute service
service: Amazon ECS / EC2
namespaces: [AWS/ECS, AWS/EC2]
severity:
  default: P3
  rules:
    - severity: P1
      all:
        - {metric: cpu_percent, op: ">=", value: 95}
        - {metric: error_rate_percent, op: ">=", value: 5}
    - severity: P2
      all:
        - {metric: cpu_percent, op: ">=", value: 95}
---
# High CPU on compute service

## Symptoms
- CloudWatch alarm on `CPUUtilization` for an ECS service, task, or EC2 Auto Scaling group.
- CPU utilization sustained above the scaling target; request latency climbing; health checks flapping.

## Severity
| Condition | Severity |
|---|---|
| CPU >= 95 percent and error rate >= 5 percent | P1 |
| CPU >= 95 percent with no elevated errors | P2 |
| Anything lower | P3 |

## Actions
1. Confirm whether CPU is high on all tasks or a single task using the per-task CPUUtilization view.
2. Check for a deploy in the last hour and compare CPU before and after it.
3. Scale out the service by increasing desired count within the autoscaling maximum.
4. Roll back the latest deploy if CPU rose immediately after it.
5. Capture a CPU profile from one hot task before replacing it.

## Do not
- Do not terminate all tasks at once.
- Do not raise the autoscaling maximum without approval from the service owner.

## Escalation
Page the owning service team if CPU stays above 95 percent for 20 minutes after scaling out.
