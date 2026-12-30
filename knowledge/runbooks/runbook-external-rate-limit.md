---
title: External API rate limit
type: runbook
date: 2025-12-03
services: payments, checkout
---

# External API rate limit

## Symptoms

- `HTTP 429 Too Many Requests` from one external host.
- Only part of the requests fail, while our own traffic is normal.

## Diagnosis

1. Compare the number of calls with the limit in the error message.
2. Look for immediate retries. `backoff_ms=0` multiplies the calls and keeps the quota exhausted.

## Actions

1. Turn off immediate retries, then add exponential backoff with jitter.
2. Respect the `Retry-After` header.
3. Ask the provider for a higher quota if normal traffic is above the limit.
