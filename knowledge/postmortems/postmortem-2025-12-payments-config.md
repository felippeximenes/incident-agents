---
title: Payments outage caused by a configuration typo
type: postmortem
date: 2025-12-10
services: payments
---

# Payments outage caused by a configuration typo

**Impact:** no payments for 18 minutes.

**Root cause:** version 2.11.0 was deployed with a typo in the name of the variable that holds the
gateway API key, so the service did not start.

**What went wrong:** the team spent 12 minutes fixing the variable instead of rolling back first.

**Actions:** the runbook now says to roll back first. An automatic configuration check was proposed
but not implemented.
