# Evaluation results

Synthetic claim packets with known answers. Layout C was never used to build rules or train models.

| Metric | Value |
|---|---|
| Claim packets / documents | 90 / 203 |
| Document classification, inbox | 95.1% |
| Document classification, unseen layout | 80.0% |
| Field extraction, seen layouts | 99.1% |
| Field extraction, unseen layout | 99.4% |
| Routing accuracy (straight through vs right exception) | 96.7% |
| Rule breaking claims caught | 40/40 |
| Risky claims keyed in automatically | 0 |
| Good claims sent to a human unnecessarily | 2 (causes: {'upper_case_name': 2}) |
| Straight through rate | 53.3% |
| Bot entry success | 100.0% of 48 claims, 0 retries |
| Bot time per claim | 0.28 s |

Exceptions by reason: {'invalid_date': 7, 'policy_inactive': 9, 'amount_exceeds_cover': 10, 'fir_missing': 5, 'estimate_mismatch': 5, 'missing_field': 6}
