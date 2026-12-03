# Scorer comparison

| Model | MAE (numeric pairs) | Within 1 | Score or abstain | Valid JSON | Valid citations | Mean latency | Cost USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| Base | 2.250 | 36.7% | 83.3% | 100.0% | 100.0% | 4025.4 ms | 0.0000 |
| Fine-Tuned | 2.317 | 33.3% | 83.3% | 100.0% | 98.6% | 2412.8 ms | 0.0000 |
| Hosted | 0.400 | 90.0% | 95.8% | 100.0% | 100.0% | 686.9 ms | 0.0133 |

All three models were evaluated on 72 human-reviewed held-out rows.
Valid citations are supplied evidence IDs. The held-out set includes labeled hypothetical practice findings.
Cost shows estimated hosted API charges. Local electricity is excluded.
No improvement on `yc-32221`, `demand_pain`. Base absolute error was 3.0. Fine-tuned absolute error was 3.0.
