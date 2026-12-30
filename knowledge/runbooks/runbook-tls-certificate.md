---
title: Expired TLS certificate
type: runbook
date: 2025-09-22
services: payments, api-gateway
---

# Expired TLS certificate

## Symptoms

- `TLS handshake failed` with `certificate has expired`.
- Failures start at an exact time, often midnight UTC, without any deploy.

## Diagnosis

1. Read `notAfter` in the error and compare it with the first failure.
2. Find out who owns the certificate: ShopLite or the external provider.

## Actions

1. If it is ours, renew it and reload the service.
2. If it belongs to a provider, open an urgent ticket with them and switch to the backup provider.
3. Never disable certificate verification, not even temporarily. It exposes payment data.
