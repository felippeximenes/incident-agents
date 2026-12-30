---
title: Slow database queries
type: runbook
date: 2025-07-16
services: postgres, inventory, checkout
---

# Slow database queries

## Symptoms

- `slow query` warnings and high `query_latency_p95_ms`.
- High Postgres CPU without more traffic.

## Diagnosis

1. Read the plan in the warning. `seq_scan` on a large table suggests a missing index.
2. Check recent migrations for `DROP INDEX` or schema changes.
3. Ignore errors that were already there before the slowness started.

## Actions

1. Recreate the index with `CREATE INDEX CONCURRENTLY`, which does not block writes.
2. Review the migration that removed it.
