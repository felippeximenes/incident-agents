---
title: Store slowdown caused by the shipping provider
type: postmortem
date: 2025-08-21
services: checkout, api-gateway
---

# Store slowdown caused by the shipping provider

**Impact:** pages took more than 8 seconds to load for 55 minutes.

**Root cause:** the shipping provider had an outage. Checkout waited 10 seconds for each quote, and
all of its workers got stuck.

**What went wrong:** the gateway was investigated first, because the alert came from there.

**Actions:** a fixed-rate table was created as a fallback. The 10-second timeout was not changed.
