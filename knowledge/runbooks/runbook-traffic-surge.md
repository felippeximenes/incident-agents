---
title: Traffic surge
type: runbook
date: 2025-11-05
services: api-gateway, checkout, payments, inventory
---

# Traffic surge

## Symptoms

- The request rate rises on every service at the same time, and CPU follows.
- Latency grows moderately while the error rate stays normal.

## Diagnosis

1. Check whether the traffic is legitimate: a known campaign in `utm_campaign` and normal conversion.
2. Traffic with no conversion or from few sources suggests abuse instead.
3. Check whether the autoscaler is at its maximum.

## Actions

1. Raise the maximum number of replicas.
2. Turn off non-essential features, such as recommendations.
3. Agree on campaign dates with marketing in advance.

Do not roll back or restart services. Nothing is broken, and a restart removes capacity.
