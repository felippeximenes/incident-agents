---
title: Postgres disk filled by temporary files
type: postmortem
date: 2025-09-30
services: postgres
---

# Postgres disk filled by temporary files

**Impact:** orders failed for 23 minutes.

**Root cause:** an analytics query without a limit created 210 GB of temporary files.

**What helped:** disk usage went from 60 to 100 percent in minutes, which ruled out normal growth.

**Actions:** `temp_file_limit` was set, and analytics moved to a replica fed by a replication slot.
