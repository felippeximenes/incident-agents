---
title: Checkout outage caused by the sales report
type: postmortem
date: 2025-06-19
services: checkout
---

# Checkout outage caused by the sales report

**Impact:** checkout failed for 41 minutes.

**Root cause:** the sales report opened one connection per store and kept all of them until the end.
The pool of 50 connections ran out.

**What helped:** active connections in checkout were at the maximum while Postgres CPU was normal.

**What went wrong:** the team followed the 2023 guide and restarted Postgres, which also took
inventory down for 6 minutes.

**Actions:** the report now uses a read replica, and a new connection pool runbook was requested.
