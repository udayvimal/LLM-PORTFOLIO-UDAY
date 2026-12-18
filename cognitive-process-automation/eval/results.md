# Evaluation results

All data is synthetic. Numbers show how the method behaves, not production results.

| Metric | Value |
|---|---|
| Intent accuracy on 40 held out utterances (unseen templates) | 95.0% |
| Intent macro F1 | 0.935 |
| Claim severity accuracy on 10 unseen descriptions | 80.0% |
| Entity extraction exact match (17 checks) | 100.0% |
| Knowledge article top 1 accuracy (10 questions) | 90% |
| Simulated journeys | 300 |
| Routed to the correct process | 92.3% |
| Resolved end to end without a human | 40.3% |
| Handed to a human with a summary | 52.0% |
| Questions per journey, merged vs one at a time | 1.36 vs 2.0 |
| Details prefilled from the first message | 0.27 per journey |
| Estimated agent handling time saved vs manual baseline | 80.1% |

Handoffs by queue: {'policy_servicing': 101, 'claims_adjuster': 54, 'payments_approval': 1}

Outcomes by process: {'Premium refund request': {'handoff': 95, 'completed': 6}, 'Motor claim intake': {'handoff': 61, 'completed': 12}, 'Policy address change': {'completed': 103}}

Handling time saved counts the manual minutes of every step the automation ran, using the
minutes in each process definition. A handoff still saves the steps done before it, because
the advisor receives the verified policy and a summary instead of starting again.
