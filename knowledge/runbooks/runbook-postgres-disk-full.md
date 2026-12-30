---
title: Postgres disk full
type: runbook
date: 2025-10-08
services: postgres
---

# Postgres disk full

## Symptoms

- `No space left on device` in the Postgres logs.
- Writes fail in every service that uses the database.
- `disk_used_percent` close to 100.

## Diagnosis

1. Find what is growing: tables, temporary files or WAL.
2. Look for inactive replication slots. An inactive slot keeps WAL files forever.

## Actions

1. Add disk space to bring writes back.
2. If a slot is inactive and nobody uses it, drop it so that Postgres can remove the old WAL.
3. Set `max_slot_wal_keep_size` and an alert at 80 percent.

Never delete files from the WAL directory by hand. It can corrupt the database.
