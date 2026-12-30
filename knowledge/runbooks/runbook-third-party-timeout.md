---
title: Slow or unavailable third-party API
type: runbook
date: 2025-08-27
services: checkout, payments
---

# Slow or unavailable third-party API

## Symptoms

- Timeouts that always name the same external host.
- High latency with a low error rate at first, then `worker pool saturated`.
- The slowness spreads to the services that call the affected one.

## Diagnosis

1. Find the service where latency rose first. The services above it are only waiting.
2. Confirm that CPU and database metrics are normal.
3. Check the status page of the provider.

## Actions

1. Turn on the fallback. For shipping quotes, use the fixed-rate table.
2. Lower the timeout to 2 seconds and open the circuit breaker.
3. Contact the provider.
