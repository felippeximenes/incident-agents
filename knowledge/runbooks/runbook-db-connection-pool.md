---
title: Database connection pool exhausted
type: runbook
date: 2025-11-18
services: checkout, inventory
---

# Database connection pool exhausted

Replaces the 2023 guide on checkout database errors.

## Symptoms

- Errors with `pool exhausted` and requests waiting for a connection.
- `db_connections_active` of the service stays at its maximum, 50 for checkout.
- Postgres itself is healthy: normal CPU and normal query latency.

## Diagnosis

1. Check whether active connections rose gradually (a leak) or suddenly (traffic or slow queries).
2. Look for `connection not returned to pool` warnings. The `job` field names the holder.
3. Compare with the request rate. A leak grows while traffic stays flat.

## Actions

1. Stop the job or feature that holds the connections.
2. Restart the affected service one replica at a time to release them.
3. Fix the code so the connection is returned even when the job fails.

Do not raise the pool size to hide a leak. It only delays the failure and can exhaust Postgres for
every service.
