# Evaluation: after-review-fix

- Date: 2026-12-30 23:10 UTC
- Code: commit d21f61f
- Model, for the agents and the judge: gpt-6-luna
- Investigations: 20, on synthetic data

## Summary

| Measure | Result |
|---|---|
| Root cause right | 15 of 20 |
| Root cause partial | 2 of 20 |
| Root cause wrong | 3 of 20 |
| Root cause failed | 0 of 20 |
| Expected evidence cited in the report | 71 of 76 |
| Investigations that used every expected tool | 19 of 20 |
| Average time | 38 s |
| Average cost | US$ 0.0093 |
| Total cost of the investigations | US$ 0.1850 |
| Total cost of the judge | US$ 0.0036 |

Costs are estimated from the tokens that the API reports.

## Investigations

| Case | Root cause | Rubric | Judge | Confidence | Evidence | Tools | Model calls | Tool calls | Time | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| 01_db_pool_exhausted | **right** | complete | agrees | 78% | 4/4 | all | 16 | 48 | 38 s | US$ 0.0070 |
| 01_db_pool_exhausted | **right** | complete | agrees | 82% | 4/4 | all | 19 | 46 | 32 s | US$ 0.0067 |
| 02_inventory_memory_leak | **right** | complete | agrees | 79% | 3/4 | all | 31 | 47 | 47 s | US$ 0.0098 |
| 02_inventory_memory_leak | **wrong** | - | - | 35% | 3/4 | all | 19 | 37 | 39 s | US$ 0.0083 |
| 03_payments_missing_config | **right** | complete | agrees | 96% | 4/4 | all | 17 | 29 | 33 s | US$ 0.0067 |
| 03_payments_missing_config | **right** | complete | agrees | 96% | 4/4 | all | 16 | 38 | 33 s | US$ 0.0066 |
| 04_tls_certificate_expired | **right** | complete | agrees | 99% | 3/3 | all | 14 | 19 | 23 s | US$ 0.0046 |
| 04_tls_certificate_expired | **right** | complete | agrees | 97% | 3/3 | all | 19 | 31 | 30 s | US$ 0.0087 |
| 05_shipping_api_timeout | **right** | complete | agrees | 92% | 5/5 | all | 17 | 56 | 36 s | US$ 0.0102 |
| 05_shipping_api_timeout | **right** | complete | agrees | 89% | 5/5 | all | 20 | 49 | 36 s | US$ 0.0081 |
| 06_campaign_traffic | **right** | complete | agrees | 68% | 4/4 | without error_summary | 19 | 75 | 59 s | US$ 0.0217 |
| 06_campaign_traffic | **right** | complete | agrees | 78% | 4/4 | all | 20 | 64 | 54 s | US$ 0.0150 |
| 07_postgres_disk_full | **wrong** | - | - | 42% | 4/4 | all | 25 | 44 | 46 s | US$ 0.0120 |
| 07_postgres_disk_full | **partial** | complete | only suspects it | 84% | 4/4 | all | 17 | 54 | 41 s | US$ 0.0097 |
| 08_fraud_api_rate_limit | **right** | complete | agrees | 82% | 4/4 | all | 18 | 37 | 30 s | US$ 0.0067 |
| 08_fraud_api_rate_limit | **right** | complete | agrees | 78% | 2/4 | all | 20 | 32 | 29 s | US$ 0.0078 |
| 09_dropped_index_with_noise | **partial** | incomplete | agrees | 90% | 4/4 | all | 16 | 35 | 27 s | US$ 0.0071 |
| 09_dropped_index_with_noise | **wrong** | incomplete | other cause | 78% | 3/4 | all | 17 | 35 | 34 s | US$ 0.0078 |
| 10_unexplained_checkout_errors | **right** | - | - | 30% | 2/2 | all | 26 | 46 | 40 s | US$ 0.0116 |
| 10_unexplained_checkout_errors | **right** | - | - | 30% | 2/2 | all | 28 | 59 | 44 s | US$ 0.0091 |

## What was missing

### 02_inventory_memory_leak (20261230-231131-6761)

- Evidence not cited: metric inventory.memory_percent

### 02_inventory_memory_leak (20261230-231810-ea45)

- Conclusion: not confirmed
- Facts not mentioned: inventory, cache, out of memory
- Evidence not cited: metric inventory.memory_percent

### 06_campaign_traffic (20261230-231402-57fb)

- Tools not used: error_summary

### 07_postgres_disk_full (20261230-231505-b10d)

- Conclusion: not confirmed
- Facts not mentioned: analytics_sync, WAL, disk

### 07_postgres_disk_full (20261230-232133-55d2)

- Conclusion: PostgreSQL storage filled, so it could not extend a database file and writes needed by checkout and inventory failed. The inactive analytics_sync replication slot retained 140 GB of WAL at 03:10 and 160 GB at 03:30, making WAL retention a likely source of storage pressure, but the evidence does not confirm that it was what filled the volume.
- Judge: The conclusion identifies the inactive analytics_sync slot retaining WAL as the likely source of storage pressure, matching the known mechanism. However, it explicitly says the evidence does not confirm that this caused the volume to fill, so it does not commit to the known cause.

### 08_fraud_api_rate_limit (20261230-232218-8d9e)

- Evidence not cited: log 'HTTP 429 Too Many Requests', log 'backoff_ms=0'

### 09_dropped_index_with_noise (20261230-231624-fd7f)

- Conclusion: Migration 0147_cleanup dropped the SKU index from `stock_items` at 10:28 UTC; subsequent SKU-filtered sequential scans drove up PostgreSQL query latency and CPU, slowing inventory stock requests and, in turn, product-page stock display.
- Judge: Both texts identify migration 0147_cleanup dropping the stock SKU index, causing scans that slow stock queries. The conclusion does not blame the unrelated receipt-email or settlement-export errors.
- Facts not mentioned: idx_stock_items_sku

### 09_dropped_index_with_noise (20261230-232252-ee5c)

- Conclusion: PostgreSQL began using sequential scans for `stock_items` lookups filtered by `sku` at 10:30 UTC, producing slow queries that delayed inventory requests and propagated latency to product pages. The logs identify the query-plan behavior but do not establish what triggered it.
- Judge: The conclusion describes the same sequential scans for stock_items lookups by sku, but says the trigger is not established and does not identify migration 0147 dropping the index as the cause. It does not blame anything that contradicts the known answer.
- Facts not mentioned: idx_stock_items_sku, 0147
- Evidence not cited: log 'DROP INDEX idx_stock_items_sku'
