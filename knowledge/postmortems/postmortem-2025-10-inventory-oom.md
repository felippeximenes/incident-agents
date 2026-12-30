---
title: Inventory restarts after the image cache release
type: postmortem
date: 2025-10-24
services: inventory
---

# Inventory restarts after the image cache release

**Impact:** stock lookups failed for about 2 minutes, three times in one day.

**Root cause:** version 3.6.0 cached product images in memory without a size limit.

**What helped:** memory rose in a straight line overnight, when there was almost no traffic.

**Actions:** the image cache was removed in version 3.6.1.
