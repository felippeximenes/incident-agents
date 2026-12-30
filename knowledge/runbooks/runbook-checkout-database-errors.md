---
title: Checkout database errors
type: runbook
date: 2023-02-09
services: checkout, postgres
---

# Checkout database errors

## Symptoms

- Checkout returns error 500 and logs that it could not get a database connection.

## Actions

1. Raise the checkout pool size from 20 to 200 connections.
2. Restart Postgres to clear old connections.
3. If the errors continue, restart checkout.

## Notes

Checkout runs as a single instance with a pool of 20 connections. Postgres is used by checkout only,
so restarting it does not affect other services.
