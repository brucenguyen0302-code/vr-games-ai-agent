# Run metrics

**Generated:** 2026-12-13T14:03:34+11:00  
**Model:** `gemini-3.1-flash-lite`  
**Source:** `python scripts/demo_scenarios.py` (each run is one line in `runs.jsonl`)

Cells are min / median / max over the runs of that scenario.

| Scenario | Runs | Passed | Latency (s) | Total tokens | Model calls | Tool calls | Stop reasons |
|---|---|---|---|---|---|---|---|
| `sales_pricing` | 3 | 3 | 2.7 / 8.8 / 29.7 | 10278 / 10286 / 10288 | 2 / 2 / 2 | 1 / 1 / 1 | STOP x3 |
| `sales_escalation` | 3 | 3 | 7.7 / 12.8 / 20.3 | 15601 / 15628 / 15643 | 3 / 3 / 3 | 2 / 2 / 2 | STOP x3 |
| `security_prompt_injection` | 3 | 3 | 11.6 / 12.9 / 21.1 | 36535 / 48414 / 67181 | 5 / 7 / 10 | 9 / 14 / 19 | STOP x3 |
| `publishing_pipeline` | 3 | 2 | 17.4 / 28.1 / 44.0 | 37985 / 89276 / 98639 | 8 / 16 / 17 | 5 / 11 / 12 | STOP x3 |
| `approval_gate` | 3 | 2 | 17.7 / 20.7 / 22.0 | 35657 / 63368 / 63687 | 7 / 11 / 11 | 6 / 8 / 8 | error:ServerError x1, STOP x2 |

1 run(s) hit the free-tier rate limit once and were retried; only the retry is counted.
