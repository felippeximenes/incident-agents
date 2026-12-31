# Evaluation: after-trigger-search

- Date: 2026-12-30 23:46 UTC
- Code: commit 6d5c0c1
- Model, for the agents and the judge: gpt-6-luna
- Investigations: 20, on synthetic data

## Summary

| Measure | Result |
|---|---|
| Root cause right | 17 of 20 |
| Root cause partial | 3 of 20 |
| Root cause wrong | 0 of 20 |
| Root cause failed | 0 of 20 |
| Expected evidence cited in the report | 70 of 76 |
| Investigations that used every expected tool | 17 of 20 |
| Average time | 53 s |
| Average cost | US$ 0.0136 |
| Total cost of the investigations | US$ 0.2714 |
| Total cost of the judge | US$ 0.0041 |

Costs are estimated from the tokens that the API reports.

## Investigations

| Case | Root cause | Rubric | Judge | Confidence | Evidence | Tools | Model calls | Tool calls | Time | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| 01_db_pool_exhausted | **right** | complete | agrees | 77% | 4/4 | all | 23 | 59 | 50 s | US$ 0.0108 |
| 01_db_pool_exhausted | **right** | complete | agrees | 72% | 4/4 | all | 27 | 35 | 42 s | US$ 0.0105 |
| 02_inventory_memory_leak | **right** | complete | agrees | 78% | 3/4 | without error_summary | 29 | 44 | 47 s | US$ 0.0149 |
| 02_inventory_memory_leak | **right** | complete | agrees | 94% | 4/4 | all | 28 | 59 | 51 s | US$ 0.0131 |
| 03_payments_missing_config | **right** | complete | agrees | 96% | 4/4 | all | 19 | 40 | 34 s | US$ 0.0081 |
| 03_payments_missing_config | **right** | complete | agrees | 94% | 4/4 | all | 16 | 36 | 33 s | US$ 0.0080 |
| 04_tls_certificate_expired | **right** | complete | agrees | 96% | 3/3 | all | 16 | 18 | 24 s | US$ 0.0066 |
| 04_tls_certificate_expired | **partial** | incomplete | agrees | 94% | 3/3 | all | 17 | 36 | 27 s | US$ 0.0055 |
| 05_shipping_api_timeout | **right** | complete | agrees | 88% | 4/5 | all | 19 | 53 | 39 s | US$ 0.0086 |
| 05_shipping_api_timeout | **right** | complete | agrees | 78% | 5/5 | all | 28 | 97 | 62 s | US$ 0.0314 |
| 06_campaign_traffic | **partial** | incomplete | agrees | 76% | 3/4 | all | 29 | 101 | 66 s | US$ 0.0195 |
| 06_campaign_traffic | **partial** | incomplete | agrees | 76% | 3/4 | without error_summary | 25 | 103 | 61 s | US$ 0.0194 |
| 07_postgres_disk_full | **right** | complete | agrees | 72% | 4/4 | all | 22 | 51 | 160 s | US$ 0.0091 |
| 07_postgres_disk_full | **right** | complete | agrees | 72% | 4/4 | all | 23 | 68 | 59 s | US$ 0.0165 |
| 08_fraud_api_rate_limit | **right** | complete | agrees | 78% | 3/4 | all | 33 | 53 | 56 s | US$ 0.0202 |
| 08_fraud_api_rate_limit | **right** | complete | agrees | 72% | 4/4 | without error_summary | 27 | 57 | 50 s | US$ 0.0124 |
| 09_dropped_index_with_noise | **right** | complete | agrees | 95% | 4/4 | all | 23 | 57 | 45 s | US$ 0.0134 |
| 09_dropped_index_with_noise | **right** | complete | agrees | 87% | 4/4 | all | 16 | 61 | 39 s | US$ 0.0130 |
| 10_unexplained_checkout_errors | **right** | - | - | 35% | 1/2 | all | 34 | 82 | 59 s | US$ 0.0156 |
| 10_unexplained_checkout_errors | **right** | - | - | 35% | 2/2 | all | 31 | 77 | 48 s | US$ 0.0147 |

## What was missing

### 02_inventory_memory_leak (20261230-234752-6af6)

- Evidence not cited: log 'reason=OOMKilled'
- Tools not used: error_summary

### 04_tls_certificate_expired (20261230-235925-7547)

- Conclusion: The api.paygate.example TLS certificate reached its notAfter time at 2026-03-05 00:00 UTC; subsequent payment requests failed TLS handshakes, driving the card payment error rate sharply upward.
- Judge: Both texts identify the expired TLS certificate for api.paygate.example as the cause of payment connection failures; the conclusion states that it drove the error rate upward.
- Facts not mentioned: expired

### 05_shipping_api_timeout (20261230-234947-caa8)

- Evidence not cited: metric api-gateway.latency_p95_ms

### 06_campaign_traffic (20261230-235029-9e16)

- Conclusion: A sustained request surge across api-gateway, checkout, payments, and inventory beginning at 20:00 UTC drove CPU sharply higher across those services and then Postgres; api-gateway was constrained at its six-replica autoscaler maximum, and gateway and checkout latency rose.
- Judge: The conclusion describes an autoscaler-limited traffic surge, consistent with the known legitimate autumn-sale peak and maximum capacity. It does not explicitly identify the campaign or state that there was no code failure, but it does not blame a contradicting cause.
- Facts not mentioned: campaign, traffic
- Evidence not cited: log 'utm_campaign=autumn-sale'

### 06_campaign_traffic (20261231-000101-b498)

- Conclusion: At 20:00 UTC on 2026-03-07, a sharp request-volume surge hit api-gateway, checkout, payments, and inventory; the added request load drove CPU up on those services from 20:01, and latency rose on api-gateway and checkout. Api-gateway was already at its six-replica autoscaling maximum, limiting its ability to add capacity.
- Judge: Both texts identify a traffic surge overwhelming capacity while autoscaling is at its maximum. The conclusion does not name the autumn-sale campaign, but it presents the surge as the cause and does not blame a conflicting cause.
- Facts not mentioned: campaign, traffic
- Evidence not cited: log 'utm_campaign=autumn-sale'
- Tools not used: error_summary

### 08_fraud_api_rate_limit (20261230-235423-d1fe)

- Evidence not cited: log 'HTTP 429 Too Many Requests'

### 08_fraud_api_rate_limit (20261231-000309-d345)

- Tools not used: error_summary

### 10_unexplained_checkout_errors (20261230-235610-6d92)

- Evidence not cited: log 'request failed: internal error'
