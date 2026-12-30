---
title: Service down after a deploy
type: runbook
date: 2025-12-12
services: api-gateway, checkout, payments, inventory
---

# Service down after a deploy

## Symptoms

- Errors start within minutes of a `deploy started` log.
- The new version logs `startup failed`, often naming a missing environment variable.

## Diagnosis

1. Compare the time of the first error with the time of the deploy.
2. Read the startup error of the new version.
3. Compare the required configuration of both versions.

## Actions

1. Roll back to the previous version. Do this first, before looking for the exact fix.
2. Add the missing configuration to the environment.
3. Deploy again and confirm that the health check passes.
