---
title: Memory leak and out-of-memory restarts
type: runbook
date: 2025-10-30
services: inventory, checkout, payments
---

# Memory leak and out-of-memory restarts

## Symptoms

- `memory_percent` climbs steadily for hours, regardless of traffic.
- The container is killed with `OOMKilled` and exit code 137, then memory drops and climbs again.
- Long garbage collection pauses shortly before the kill.

## Diagnosis

1. Plot memory over several hours. A leak is a slope, while a traffic peak follows the request rate.
2. Check cache size logs. `evicted=0` with a growing `entries` count means the cache has no limit.
3. Check which version introduced the growth.

## Actions

1. Restart replicas one at a time before they reach the limit.
2. Roll back to the last version without the growth, or set a maximum cache size.
3. Raising the memory limit only buys time.
